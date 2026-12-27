import {
  canvas,
  circleMarker,
  control,
  map as createMap,
  polyline,
  tileLayer,
  type CircleMarker,
  type LatLngTuple,
  type Map as LeafletMap,
  type Polyline,
} from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect, useRef } from 'react'
import type { Sample } from '../api/activities'
import { TILE_MAX_ZOOM, TILE_SOURCE, TILE_URL } from '../map'
import { nearestIndex, type Metric } from '../metrics'
import { isRouteFaded, routeColor, routePoints } from '../route'

type Props = {
  samples: Sample[]
  metric: Metric | undefined
  cursor: number | null
  highlight: [number, number] | null
  /** Es kommt keine einzige Kachel an, z. B. ohne Internet. */
  onFail: () => void
}

type Layers = { map: LeafletMap; parts: Polyline[]; cursor: CircleMarker }

const DARK = '#0d2620'
const LIGHT = '#f4f1e8'

/** Wie .route-reveal in index.css, damit sich beide Strecken gleich zeichnen. */
const DRAWING = { duration: 1600, easing: 'cubic-bezier(0.35, 0.1, 0.25, 1)' }
/** So lange wartet das Zeichnen höchstens auf die Kacheln. */
const TILE_WAIT_MS = 800

/** Platz der Zoom-Knöpfe samt Abstand zum Rand. */
const ZOOM_SIZE = { x: 50, y: 88 }

/** Die Ecke, in der die Zoom-Knöpfe am wenigsten von der Strecke verdecken. */
function freeCorner(map: LeafletMap, line: LatLngTuple[]): 'topleft' | 'topright' | 'bottomleft' {
  const { x: width, y: height } = map.getSize()
  const spots = line.map((position) => map.latLngToContainerPoint(position))
  const corners = [
    { name: 'topleft', isLeft: true, isTop: true },
    { name: 'topright', isLeft: false, isTop: true },
    { name: 'bottomleft', isLeft: true, isTop: false },
  ] as const
  const hidden = corners.map(
    ({ isLeft, isTop }) =>
      spots.filter(
        ({ x, y }) =>
          (isLeft ? x : width - x) < ZOOM_SIZE.x && (isTop ? y : height - y) < ZOOM_SIZE.y,
      ).length,
  )
  return corners[hidden.indexOf(Math.min(...hidden))].name
}

/**
 * Die Strecke auf der echten Karte (US-19), gefärbt wie die gezeichnete. Wird erst geladen,
 * wenn sie gebraucht wird. Die Koordinaten bleiben im Browser, nur Kacheln werden geholt.
 */
function RouteMap({ samples, metric, cursor, highlight, onFail }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const layers = useRef<Layers | null>(null)

  useEffect(() => {
    const at = (sample: Sample): LatLngTuple => [sample.lat!, sample.lon!]
    const points = routePoints(samples)
    const isStill = matchMedia('(prefers-reduced-motion: reduce)').matches
    const map = createMap(box.current!, {
      zoomControl: false,
      // Mit einem Finger und dem Mausrad scrollt die Seite, zwei Finger bewegen die Karte.
      scrollWheelZoom: false,
      dragging: !matchMedia('(pointer: coarse)').matches,
      // Halbe Stufen, damit die Strecke den kleinen Rahmen besser füllt.
      zoomSnap: 0.5,
      renderer: canvas({ padding: 0.5 }),
      zoomAnimation: !isStill,
      fadeAnimation: !isStill,
    })
    map.attributionControl.setPrefix(false)

    let hasTile = false
    const tiles = tileLayer(TILE_URL, { maxZoom: TILE_MAX_ZOOM, attribution: TILE_SOURCE })
      .on('tileload', () => (hasTile = true))
      .on('tileerror', () => {
        if (!hasTile) onFail()
      })

    // Dunkler Rand, damit sich die Farben von der Karte abheben.
    const route = polyline(points.map(at), { color: DARK, weight: 7, interactive: false })
    map.fitBounds(route.getBounds(), {
      paddingTopLeft: [14, 14],
      // Unten steht die Quelle der Karte.
      paddingBottomRight: [14, 32],
      animate: false,
    })
    route.addTo(map)
    control
      .zoom({
        position: freeCorner(map, points.map(at)),
        zoomInTitle: 'Vergrößern',
        zoomOutTitle: 'Verkleinern',
      })
      .addTo(map)
    // Alles liegt von Anfang an in der richtigen Reihenfolge, das Zeichnen füllt es nur.
    route.setLatLngs([])
    const parts = points
      .slice(1)
      .map(() => polyline([], { weight: 4, interactive: false }).addTo(map))
    const dot = { radius: 6, weight: 3, fillOpacity: 1, interactive: false }
    const finish = circleMarker(at(points.at(-1)!), {
      ...dot,
      color: LIGHT,
      fillColor: DARK,
      opacity: 0,
      fillOpacity: 0,
    }).addTo(map)
    circleMarker(at(points[0]), { ...dot, color: DARK, fillColor: LIGHT }).addTo(map)
    layers.current = {
      map,
      parts,
      cursor: circleMarker(at(points[0]), { ...dot, radius: 8, color: LIGHT }),
    }

    let drawn = 0
    /** Zeichnet die Strecke bis zu diesem Anteil, 1 ist das Ziel. */
    function drawTo(share: number) {
      const start = points[0].distance_m
      const reached = start + share * (points.at(-1)!.distance_m - start)
      const before = drawn
      while (drawn < parts.length && (share >= 1 || points[drawn + 1].distance_m <= reached)) {
        parts[drawn].setLatLngs([at(points[drawn]), at(points[drawn + 1])])
        drawn += 1
      }
      if (drawn > before) route.setLatLngs(points.slice(0, drawn + 1).map(at))
      if (share >= 1) finish.setStyle({ opacity: 1, fillOpacity: 1 })
    }

    let frame = 0
    let drawing: Animation | undefined
    function draw() {
      if (drawing) return
      // Bewegt selbst nichts, liefert nur den Fortschritt mit derselben Kurve wie im CSS.
      drawing = box.current!.animate([], { ...DRAWING, fill: 'both' })
      const step = () => {
        const share = drawing?.effect?.getComputedTiming().progress ?? 1
        drawTo(share)
        if (share < 1) frame = requestAnimationFrame(step)
      }
      step()
    }
    if (isStill) drawTo(1)
    else tiles.once('load', draw)
    const wait = isStill ? undefined : setTimeout(draw, TILE_WAIT_MS)
    tiles.addTo(map)

    const observer = new ResizeObserver(() => map.invalidateSize({ animate: false }))
    observer.observe(box.current!)
    return () => {
      observer.disconnect()
      clearTimeout(wait)
      cancelAnimationFrame(frame)
      drawing?.cancel()
      layers.current = null
      map.remove()
    }
  }, [samples, onFail])

  useEffect(() => {
    const points = routePoints(samples)
    const colorOf = routeColor(points, metric)
    layers.current?.parts.forEach((part, index) =>
      part.setStyle({ color: colorOf(points[index + 1]) }),
    )
  }, [samples, onFail, metric])

  useEffect(() => {
    const points = routePoints(samples)
    layers.current?.parts.forEach((part, index) =>
      part.setStyle({ opacity: isRouteFaded(points[index + 1], cursor, highlight) ? 0.25 : 1 }),
    )
    if (!layers.current) return
    const { map, cursor: marker } = layers.current
    if (cursor === null) {
      marker.remove()
      return
    }
    const current = points[nearestIndex(points, cursor)]
    marker.setLatLng([current.lat!, current.lon!])
    marker.setStyle({ fillColor: routeColor(points, metric)(current) })
    marker.addTo(map)
  }, [samples, onFail, metric, cursor, highlight])

  return (
    <div ref={box} className="route-map" role="group" aria-label="Deine Strecke auf der Karte" />
  )
}

export default RouteMap
