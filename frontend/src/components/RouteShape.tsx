/**
 * Streckenform als Linie, der Punkt markiert den Start. Ohne GPS steht dort das
 * Symbol einer Laufbahn. Gezeichnet wird nur aus eigenen Daten, ohne Kartendienst.
 */
function RouteShape({ route }: { route: [number, number][] | null }) {
  if (!route || route.length < 2) {
    return (
      <svg className="route-shape no-route" viewBox="0 0 112 112" aria-hidden="true">
        <rect x="16" y="34" width="80" height="44" rx="22" />
        <rect x="34" y="50" width="44" height="12" rx="6" />
      </svg>
    )
  }
  const [startX, startY] = route[0]
  return (
    // Rand von 6 Einheiten, damit Linie und Startpunkt nicht abgeschnitten werden.
    <svg className="route-shape" viewBox="-6 -6 112 112" aria-hidden="true">
      <polyline points={route.map(([x, y]) => `${x},${y}`).join(' ')} />
      <circle cx={startX} cy={startY} r="5" />
    </svg>
  )
}

export default RouteShape
