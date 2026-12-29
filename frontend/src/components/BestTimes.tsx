import { useEffect, useRef, useState } from 'react'
import type { BestDistance, DistanceBests } from '../api/progress'
import { DISTANCE_NAMES, forgetBest, rememberBest, returnBest, yearBests } from '../bestTimes'
import { formatDate, formatDuration, formatPace } from '../format'
import { activityHref } from '../routing'
import BestTimeChart from './BestTimeChart'
import DistancePicker from './DistancePicker'
import Medal from './Medal'

type Props = { bests: DistanceBests[]; today: string }

/** Die Distanz mit der neuesten Bestzeit, bei mehreren aus einem Lauf die längste. */
function latestDistance(bests: DistanceBests[]): BestDistance {
  const since = (item: DistanceBests) => item.best[0].start_time
  return bests.reduce((latest, item) => (since(item) >= since(latest) ? item : latest)).distance
}

/** Bestzeiten über feste Distanzen (US-23): eine Distanz wählen, darunter ihr Treppchen. */
function BestTimes({ bests, today }: Props) {
  // Vom Lauf zurück ist dieselbe Distanz wieder gewählt.
  const [chosen, setChosen] = useState<BestDistance | null>(returnBest)
  const card = useRef<HTMLDivElement>(null)
  const item =
    bests.find((entry) => entry.distance === chosen) ??
    bests.find((entry) => entry.distance === (bests.length > 0 ? latestDistance(bests) : null))

  useEffect(() => {
    if (!returnBest()) return
    forgetBest()
    card.current?.scrollIntoView({ block: 'start' })
  }, [])

  if (!item) return null

  function select(distance: BestDistance) {
    const box = card.current
    // Ohne Graph ist eine Distanz niedriger. Würde die Seite dabei kürzer, spränge die Bahn
    // unter dem Finger weg.
    if (box) box.style.minHeight = `${box.offsetHeight}px`
    setChosen(distance)
  }

  return (
    <div ref={card} className="best-times">
      <section className="card" aria-labelledby="best-times-title">
        <h2 id="best-times-title">Bestzeiten</h2>
        <DistancePicker bests={bests} selected={item.distance} onSelect={select} />
        <Distance key={item.distance} item={item} today={today} />
      </section>
    </div>
  )
}

type DistanceProps = { item: DistanceBests; today: string }

function Distance({ item, today }: DistanceProps) {
  const { distance, best } = item
  const recent = yearBests(item.runs, today)
  // Zwei Punkte sagen noch nichts, dann steht das Treppchen allein.
  const hasChart = recent.length > 2

  return (
    <div className={hasChart ? 'best-detail' : 'best-detail is-single'}>
      <ol className="podium" aria-label={`Beste Zeiten über ${DISTANCE_NAMES[distance]}`}>
        {best.map((entry, index) => (
          <li key={entry.activity_id} className={`step-${index + 1}`}>
            <a
              href={activityHref(entry.activity_id, 'fortschritt', distance)}
              onClick={() => rememberBest(distance)}
            >
              <Medal rank={index + 1} size={index === 0 ? 48 : 38} />
              <span className="podium-step">
                <strong>
                  {/* Ohne Distanz von der Uhr, z. B. bei GPX, ist die Zeit nur ungefähr. */}
                  {entry.distance_estimated && <small>ca. </small>}
                  {formatDuration(entry.seconds)}
                </strong>
                <span>{formatPace(entry.seconds / (item.distance_m / 1000))}</span>
                <span>{formatDate(entry.start_time)}</span>
              </span>
            </a>
          </li>
        ))}
      </ol>
      {hasChart && <BestTimeChart item={item} runs={recent} today={today} />}
    </div>
  )
}

export default BestTimes
